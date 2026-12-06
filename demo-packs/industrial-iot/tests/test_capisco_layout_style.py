"""Checks the look of the exported pages: full width, short titles, no explanation text, compact tiles and grids."""
from __future__ import annotations

import json

from test_capisco_content import layouts, widgets

# The only text widgets: the control room's attribution footer and the synthetic-label caveat next to rule quality figures.
INFO_LINES = {"cr-footer", "rq-explain"}
TITLE_MAX = 28
TITLED = ("chart", "aggrid", "heatmap", "sankey", "treemap", "histogram", "scatter", "statetimeline", "radar",
          "tree", "geomap", "graph", "gantt", "horizon", "bullet", "keyvalue", "recordtimeline", "partition",
          "waterfall", "parcoords", "roc",
          "confusion", "eventtimeline", "signallist", "referencecomparison", "approvalpanel", "sunburst", "jsonviewer")


def all_widgets() -> list:
    return [(name, w) for name, layout in layouts().items() for w in widgets(layout)]


def test_pages_use_the_full_width():
    for name, layout in layouts().items():
        assert not {"canvasMaxWidth", "canvasMaxWidthType"} & set(layout["settings"]), name


def test_no_explanation_text_on_any_page():
    texts = {w["id"]: w for _, w in all_widgets() if w["type"] == "text"}
    assert set(texts) == INFO_LINES
    for widget_id, w in texts.items():
        assert w["properties"]["variant"] == "caption" and w["properties"]["nowrap"] == "true", widget_id
        assert len(w["content"]) <= 100 and "\n" not in w["content"], widget_id
    footers = [name for name, w in all_widgets() if w["id"] == "cr-footer"]
    assert footers == ["Control room"]


def test_widget_titles_are_short():
    for name, w in all_widgets():
        title = w["content"] if w["type"] in TITLED else w["properties"].get("label", "")
        if w["type"] not in TITLED + ("bignumber", "stat", "gauge", "funnel"):
            continue
        assert len(title) <= TITLE_MAX, (name, w["id"], title)
        assert "(" not in title and ":" not in title, (name, w["id"], title)


def test_tiles_and_charts_have_no_subtitle_lines():
    for name, w in all_widgets():
        props = w["properties"]
        assert not props.get("description"), (name, w["id"])
        if w["type"] == "chart":
            assert not props.get("sourceNotice"), (name, w["id"])
        if w["type"] == "signallist":
            assert all(s.get("source") == "" and not s.get("category") for s in json.loads(props["signals"])), w["id"]


def test_grids_have_compact_headers():
    grids = [w for _, w in all_widgets() if w["type"] == "aggrid"]
    assert grids and all(w["properties"]["compactHeader"] == "true" for w in grids)

