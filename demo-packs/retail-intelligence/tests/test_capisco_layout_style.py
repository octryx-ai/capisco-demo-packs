"""Checks the look of the exported pages: full width, short titles, no explanation text, studio layout, charts and grids."""
from __future__ import annotations

import json

from test_capisco_content import layouts, widgets

# The only text widget: the cockpit's attribution footer.
INFO_LINES = {"cc-footer"}
TITLE_MAX = 28
TITLED = ("chart", "aggrid", "heatmap", "treemap", "histogram", "choropleth", "chord", "graph", "radar",
          "eventtimeline", "signallist", "referencecomparison", "approvalpanel", "jsonviewer",
          "pivot", "calendarheatmap", "sankey", "geomap")


def all_widgets() -> list:
    return [(name, w) for name, layout in layouts().items() for w in widgets(layout)]


def test_pages_use_the_full_width():
    for name, layout in layouts().items():
        assert not {"canvasMaxWidth", "canvasMaxWidthType"} & set(layout["settings"]), name


def test_no_explanation_text_on_any_page():
    texts = {w["id"]: (name, w) for name, w in all_widgets() if w["type"] == "text"}
    assert set(texts) == INFO_LINES
    name, footer = texts["cc-footer"]
    assert name == "Explore" and footer["properties"]["variant"] == "caption"
    assert len(footer["content"]) <= 100 and "\n" not in footer["content"]


def test_widget_titles_are_short():
    for name, w in all_widgets():
        if w["type"] not in TITLED + ("bignumber", "stat", "funnel"):
            continue
        title = w["content"] if w["type"] in TITLED else w["properties"].get("label", "")
        assert len(title) <= TITLE_MAX, (name, w["id"], title)
        assert "(" not in title and ":" not in title, (name, w["id"], title)


def test_tiles_and_charts_have_no_subtitle_lines_or_notes():
    for name, w in all_widgets():
        props = w["properties"]
        assert not props.get("description"), (name, w["id"])
        if w["type"] in ("heatmap", "treemap", "chord", "graph", "choropleth", "chart", "eventtimeline"):
            assert props.get("showNotes") == "false", (name, w["id"])
        if w["type"] == "signallist":
            assert all(s.get("source") == "" for s in json.loads(props["signals"])), w["id"]


def test_key_figures_are_integrated_into_the_studio_views():
    rendered = layouts()
    assert not any(w["type"] in ("stat", "bignumber") for _, w in all_widgets())
    assert rendered["Explore"]["settings"]["themeTokens"]
    page_types = {name: {w["type"] for w in widgets(layout)} for name, layout in rendered.items()}
    assert {"pivot", "sankey", "calendarheatmap", "geomap", "choropleth", "graph"} <= page_types["Explore"]
    assert "card" in page_types["Product catalogue"] & page_types["Customer 360"] & page_types["Product 360"]
    assert {"aggrid", "approvalpanel", "recordsummary"} <= page_types["Returns queue"]
    for _, w in all_widgets():
        if w["type"] == "graph":
            assert w["properties"]["nodeIcons"] == "true"
            assert w["properties"]["edgeColorField"] and w["properties"]["highlightColors"]


def test_grids_have_compact_headers():
    grids = [w for _, w in all_widgets() if w["type"] == "aggrid"]
    assert grids and all(w["properties"]["compactHeader"] == "true" for w in grids)
