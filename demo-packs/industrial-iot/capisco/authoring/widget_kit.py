"""Builders for the analytic widgets of the cockpit and Machine 360 pages, plus tab placement and lazy queries."""
from __future__ import annotations

from layout_kit import as_json, widget

# Machine states: the same red / orange / amber / green as the state badges of the grids (layout_kit.TONES).
STATE_COLORS = {"down": "#c0392b", "high": "#e8743b", "elevated": "#e0b13a", "normal": "#3f8f6b"}
# One colour per failure mode wherever a widget lets the colour be fixed (scatter, histograms).
MODE_COLORS = {"HDF heat dissipation": "#eb6834", "OSF overstrain": "#eda100", "PWF power": "#4a3aa7",
               "TWF tool wear": "#2a78d6", "RNF random": "#e87ba4", "no failure": "#c3cad3"}
# Key figure tiles: label, value, % delta and a sparkline of the last 12 days.
TILE_HEIGHT = 132
# Notes under a drawing (truncation, zoom hints) go into the title tooltip; titles stay the only text.
QUIET = {"showNotes": "false"}


def sized(item: dict, height: int) -> dict:
    """A fixed tile height in px; frame widgets (sankey, heatmap, ...) fill the tile."""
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
    """A key figure with delta against `compare` and a sparkline of `trend` (daily history, at most 12 points).

    No description line and no absolute difference: a tile is label, value, % delta and sparkline."""
    return sized(widget(widget_id, "bignumber", 0, span, "", label=label, queryName=query,
                  valueField=value, agg="first", compareField=compare, compareLabel=compare_label, trendField=trend,
                  timeField=time, format=fmt, decimals=decimals, unit=unit, showSparkline="true" if trend else "false",
                  showAbsoluteDelta="false", invertDelta="true" if invert else "false"), height)


def kpi(widget_id, label, query, span, value, trend="", fmt="", unit="", icon="", invert=False, decimals="0",
        suffix="%"):
    """A stat tile for a figure without history, label as written like the bignumber tiles; `trend` is a column
    with a signed change shown as arrow and number."""
    return widget(widget_id, "stat", 0, span, "", label=label, queryName=query, valueField=value, agg="first",
                  trendField=trend, trendSuffix=suffix, format=fmt, unit=unit, icon=icon, decimals=decimals,
                  invertTrendColor="true" if invert else "false", clickEvent="", uppercaseLabel="false")


def gauge(widget_id, label, query, span, value, maximum="100", target="", unit="", thresholds=None):
    bands = thresholds or [{"max": 60, "status": "critical"}, {"max": 80, "status": "warning"},
                           {"max": 100, "status": "good"}]
    return sized(widget(widget_id, "gauge", 0, span, "", label=label, queryName=query,
                        valueField=value, max=maximum, target=target, format="decimal", decimals="1", unit=unit,
                        thresholds=as_json(bands), **QUIET), 250)


def sankey(widget_id, title, query, span, height=380):
    return sized(widget(widget_id, "sankey", 0, span, title, queryName=query, sourceField="source",
                        targetField="target", valueField="value", dataLimit="500", **QUIET), height)


def heatmap(widget_id, title, query, span, x, y, value, height=320, x_sort="", y_sort="", agg="sum"):
    props = dict(queryName=query, xField=x, yField=y, valueField=value, agg=agg, maxCells="2500", **QUIET)
    if x_sort:
        props["xSortField"] = x_sort
    if y_sort:
        props["ySortField"] = y_sort
    return sized(widget(widget_id, "heatmap", 0, span, title, **props), height)


def treemap(widget_id, title, query, span, label, value, group="", height=360):
    """Each group names itself in its top-left tile (Capisco 0.0.3)."""
    return sized(widget(widget_id, "treemap", 0, span, title, queryName=query, labelField=label, valueField=value,
                        groupField=group, dataLimit="100", **QUIET), height)


def histogram(widget_id, title, query, span, value, group="", bin_width="", bins="20", log=False, height=320,
              colors=None):
    """Up to six groups (no "Other" bundle for the five failure modes); `colors` fixes the colour per group."""
    return sized(widget(widget_id, "histogram", 0, span, title, queryName=query, valueField=value, groupField=group,
                        groupMode="stacked", bins=bins, binWidth=bin_width, logScale="true" if log else "false",
                        showMarkers="false", dataLimit="20000", maxGroups="6", colorMap=as_json(colors or {}),
                        **QUIET), height)


def scatter(widget_id, title, query, span, x, y, series="", height=380, colors=None):
    return sized(widget(widget_id, "scatter", 0, span, title, queryName=query, xField=x, yField=y,
                        seriesField=series, dataLimit="2000", showTrend="false", colorMap=as_json(colors or {}),
                        **QUIET), height)


def state_timeline(widget_id, title, query, span, entity, state, time, height=560, link=None):
    props = dict(queryName=query, entityField=entity, stateField=state, timeField=time, maxTracks="30",
                 stateColors=as_json(STATE_COLORS), display="segments", **QUIET)
    if link:
        props["link"] = as_json(link)
    return sized(widget(widget_id, "statetimeline", 0, span, title, **props), height)


def funnel(widget_id, label, query, span, height=320):
    return sized(widget(widget_id, "funnel", 0, span, "", label=label, queryName=query, stages="",
                        labelField="label", valueField="items", format="integer", decimals="0", **QUIET), height)


def radar(widget_id, title, query, span, axis, values, height=360):
    return sized(widget(widget_id, "radar", 0, span, title, queryName=query, axisField=axis, valueFields=values,
                        emptyText="No sensor values for this machine", **QUIET), height)


def confusion(widget_id, title, query, span, label_field, score_field, threshold="0.7", height=360):
    """Raw mode with a threshold slider: precision and recall follow the slider in the browser."""
    return sized(widget(widget_id, "confusion", 0, span, title, queryName=query, labelField=label_field,
                        scoreField=score_field, positiveValue="1", threshold=threshold, allowThresholdChange="true",
                        thresholdMin="0.1", thresholdMax="1", thresholdStep="0.05", dataLimit="20000", **QUIET),
                 height)


def signal_list(widget_id, title, query, span, signals: list, tone="concern", empty=""):
    return widget(widget_id, "signallist", 0, span, title, queryName=query, tone=tone, signals=as_json(signals),
                  sourcePlacement="row", emptyText=empty)


def reference_comparison(widget_id, title, query, span, count_field, fields: list):
    """No notice line: without a sourceNotice Capisco 0.0.3 draws no box."""
    return widget(widget_id, "referencecomparison", 0, span, title, queryName=query, countField=count_field,
                  minimumCount="3", maximumCount="500", fields=as_json(fields), sourceNotice="",
                  insufficientText="Too few machines of this type for a comparison.")


def event_timeline(widget_id, title, query, span, height=420, **extra):
    props = dict(queryName=query, timelineStyle="lanes", timeField="started_at", labelField="", labelFormat="text",
                 colorField="tone", laneField="event_kind", idField="ref_id", timeZone="UTC", zoom="true",
                 showRangeControl="true", clickAction="select", topLabels="0",
                 colors=as_json({"critical": "critical", "warning": "warning", "good": "good", "info": "#3b6fb6"}),
                 tooltipFields=as_json([{"field": "title", "label": "What"}, {"field": "detail", "label": "Detail"}]),
                 emptyText="No events for this machine", **QUIET)
    props.update(extra)
    return sized(widget(widget_id, "eventtimeline", 0, span, title, **props), height)
