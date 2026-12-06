"""Integration map and the standing-order schedule."""
from __future__ import annotations

from layout_kit import as_json, badge_column, column_config, grid, heading, page, page_link, query, row, text, widget
from page_cockpit import health_queries
from widget_kit import sized

NAVY, TEAL, BLUE, SLATE = "#163252", "#087c80", "#3576a0", "#617585"
STATUS = {"ok": "#137860", "degraded": "#ad6814", "down": "#b63743", "unknown": SLATE,
          "verified": "#137860", "review_due": "#ad6814", "open": "#137860", "blocked": "#b63743"}


def graph(widget_id, query_name, span, height, groups, edge_colors, **extra):
    return sized(widget(widget_id, "graph", 0, span, "", queryName=query_name, format="edges",
                        layout="radial", graphStyle="classic", toolbar="basic", nodeIcons="true",
                        sourceLabelField="source_label", targetLabelField="target_label",
                        sourceGroupField="source_group", targetGroupField="target_group",
                        sourceHighlightField="source_status", targetHighlightField="target_status",
                        edgeColorField="outcome", edgeColors=as_json(edge_colors),
                        highlightColors=as_json(STATUS), typeIcons=as_json({key: val[0] for key, val in groups.items()}),
                        nodeColors=as_json({key: val[1] for key, val in groups.items()}), **extra), height)


def service_map(ds, ids):
    # A registered SQL statement combines the topology with values from the registered connector queries.
    # Empty snapshots (during startup or after a read error) stay explicitly unknown.
    sql = """
    WITH health(service, status, rate) AS (VALUES
      ('ledger', nullif('{{queries.ledger_health.data[0].status}}', ''),
       nullif('{{queries.ledger_health.data[0].errorRateLast15m}}', '')::numeric),
      ('risk', nullif('{{queries.risk_health.data[0].status}}', ''),
       nullif('{{queries.risk_health.data[0].errorRateLast15m}}', '')::numeric)
    ), nodes(id, label, kind, service) AS (VALUES
      ('capisco', 'Capisco', 'Platform', null),
      ('c-ledger', 'Ledger REST', 'Connector', 'ledger'),
      ('c-risk', 'Risk REST', 'Connector', 'risk'),
      ('ops-ledger', 'Ledger Ops', 'Connector', 'ledger'),
      ('ops-risk', 'Risk Ops', 'Connector', 'risk'),
      ('api-ledger', 'Ledger API', 'Ledger service', 'ledger'),
      ('api-risk', 'Risk check API', 'Risk service', 'risk'),
      ('customers', 'Customers', 'Customer operations', 'ledger'),
      ('cards', 'Cards', 'Card operations', 'ledger'),
      ('payments', 'Book payment', 'Payment operations', 'ledger'),
      ('orders', 'Standing orders', 'Payment operations', 'ledger'),
      ('payee', 'Name check', 'Risk operations', 'risk'),
      ('score', 'Risk score', 'Risk operations', 'risk')
    ), edges(source, target) AS (VALUES
      ('capisco','c-ledger'), ('capisco','c-risk'), ('capisco','ops-ledger'), ('capisco','ops-risk'),
      ('c-ledger','api-ledger'), ('c-risk','api-risk'), ('ops-ledger','api-ledger'), ('ops-risk','api-risk'),
      ('api-ledger','customers'), ('api-ledger','cards'), ('api-ledger','payments'), ('api-ledger','orders'),
      ('api-risk','payee'), ('api-risk','score')
    )
    SELECT e.source, e.target, s.label AS source_label, t.label AS target_label,
           s.kind AS source_group, t.kind AS target_group,
           CASE WHEN s.service IS NOT NULL THEN coalesce(h.status, 'unknown') END AS source_status,
           coalesce(h.status, 'unknown') AS target_status,
           CASE WHEN h.rate IS NULL THEN 'No reading' WHEN h.rate = 0 THEN '0% failed'
                WHEN h.rate < 0.05 THEN 'Under 5% failed' ELSE '5%+ failed' END AS outcome,
           CASE WHEN h.rate IS NOT NULL THEN to_char(h.rate * 100, 'FM990.00') || '%' END AS error_rate
    FROM edges e JOIN nodes s ON s.id = e.source JOIN nodes t ON t.id = e.target
    LEFT JOIN health h ON h.service = t.service
    """
    edge_colors = {"No reading": "#8698a6", "0% failed": "#138c82",
                   "Under 5% failed": "#bd801c", "5%+ failed": "#b63743"}
    groups = {"Platform": ("computer", NAVY), "Connector": ("ip", BLUE),
              "Ledger service": ("bank", NAVY), "Risk service": ("verified", TEAL),
              "Customer operations": ("person", TEAL), "Card operations": ("card", BLUE),
              "Payment operations": ("transfer", NAVY), "Risk operations": ("verified", TEAL)}
    actions = [
        {"label": "Open Customer 360", "groups": ["Customer operations", "Card operations"],
         "link": {"pageId": ids["Customer 360"]}},
        {"label": "Open Payment desk", "groups": ["Payment operations", "Risk operations"],
         "link": {"pageId": ids["Payment desk"]}},
        {"label": "Open Service health", "groups": ["Connector", "Ledger service", "Risk service"],
         "link": {"pageId": ids["Service health"]}},
    ]
    network = graph("sm-map", "service_edges", 12, 635, groups, edge_colors,
                    focusNode="capisco", nodeScale="1.55", densityDefault="compact", nodeActions=as_json(actions),
                    nodeDetailFields=as_json([{"field": "source_status", "targetField": "target_status",
                                               "label": "Service status"},
                                              {"field": "error_rate", "label": "Failed calls · 15 min"}]),
                    edgeTooltipFields=as_json([{"field": "error_rate", "label": "Failed calls · 15 min"}]))
    network["content"] = "Banking integrations"
    return page("Service map", [
        row("sm-title", [heading("sm-heading", "Service map", level="h1", icon="Network"),
                         text("sm-context", "Capisco → REST connectors → external services → banking operations.")],
            columnFlow="rows", stackGap=4),
        row("sm-canvas", [network]),
    ], health_queries() + [query("service_edges", ds["Service calls"], sql,
                                  "Topology with health from the service connectors", refreshIntervalMs=5000)])


def standing_orders(ds, ids):
    # Match the Ledger mock's next-execution rule, including the cutoff at the current UTC day.
    schedule = """
    WITH clock AS (SELECT (now() AT TIME ZONE 'UTC')::date AS today),
    candidates AS (
      SELECT o.*, a.customer_id, c.display_name, today,
             date_trunc('month', today)::date + (least(o.day_of_month, 28) - 1) AS due
      FROM banking.standing_orders o JOIN banking.accounts a USING (account_id)
      JOIN banking.customers c USING (customer_id) CROSS JOIN clock
    )
    SELECT *, CASE WHEN status = 'active' THEN CASE WHEN due > today THEN due
                   ELSE (date_trunc('month', today) + interval '1 month')::date
                        + (least(day_of_month, 28) - 1) END END AS next_execution
    FROM candidates
    """
    queries = [
        query("calendar", ds["Accounts"], f"SELECT next_execution AS day, count(*) AS executions FROM ({schedule}) s "
              "WHERE next_execution IS NOT NULL GROUP BY 1 ORDER BY 1", "Upcoming runs per UTC day"),
        query("execution_lanes", ds["Accounts"], f"""
              SELECT next_execution AS start_day, next_execution + 1 AS end_day, currency,
                     count(*)::text || ' orders · ' || to_char(next_execution, 'FMDD Mon') AS executions
              FROM ({schedule}) s WHERE next_execution IS NOT NULL GROUP BY 1, 2, 3 ORDER BY 1, 3
              """, "Upcoming executions grouped by day and currency"),
        query("order_register", ds["Accounts"], "SELECT next_execution, status, creditor_name, display_name, account_id, "
              f"amount, currency, day_of_month, standing_order_id, customer_id FROM ({schedule}) s "
              "ORDER BY next_execution NULLS LAST, standing_order_id", "Standing orders and next execution", limit=500),
    ]
    calendar = sized(widget("so-calendar", "calendarheatmap", 9, 3, "Runs by day",
                            queryName="calendar", dateField="day", valueField="executions",
                            valueFormat="integer", showNotes="false", exportMenu="false"), 310)
    gantt = sized(widget("so-gantt", "gantt", 0, 9, "Upcoming execution batches",
                         queryName="execution_lanes", labelField="executions", startField="start_day",
                         endField="end_day", laneField="currency", colorField="currency",
                         colorScheme="byPosition", showToday="false", showNotes="false", exportMenu="false"), 310)
    register = grid("so-register", "Standing order register", "order_register", 0, 12, {
        "next_execution": column_config("Next run", "date", 125),
        "status": badge_column("Status", ["active", "paused"], 125),
        "creditor_name": column_config("Payee", width=200),
        "display_name": column_config("Customer", width=170),
        "account_id": column_config("Account", width=115),
        "amount": column_config("Amount", "number", 110, decimals=2),
        "currency": column_config("Currency", width=110),
        "day_of_month": column_config("Day of month", "number", 120, decimals=0),
        "standing_order_id": column_config("Order", width=120),
        "customer_id": {"title": "Customer ID", "hidden": True},
    }, page_size=10, max_height=430,
        linkColumns={"display_name": page_link(ids["Customer 360"], "customer_id", "customer_id")})
    gantt["columnRow"] = calendar["columnRow"] = 0
    register["columnRow"] = 1
    return page("Standing orders", [
        row("so-head", [heading("so-title", "Standing orders", level="h1", icon="CalendarClock"),
                        text("so-context", "Upcoming runs use the Ledger schedule in UTC. Paused orders stay in the register.")],
            columnFlow="rows", stackGap=4),
        row("so-body", [gantt, calendar, register], columnFlow="rows"),
    ], queries)
