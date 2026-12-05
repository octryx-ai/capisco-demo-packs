"""SQL of the Plant cockpit page queries: the header filters (site, line, machine type, period) apply everywhere.

"Now" is the last record of the demo data (industrial_cockpit.clock); the period counts whole UTC days back from it.
"""
from __future__ import annotations

FLEET = "industrial_cockpit"
AS_OF_DAY = f"(SELECT as_of_day FROM {FLEET}.clock)"
AS_OF = f"(SELECT as_of FROM {FLEET}.clock)"
PERIOD = "coalesce(nullif('${filter.period}', '')::int, 28)"
# Machines with their place in the plant, for tables that only carry asset_id.
MACHINES = ("(SELECT a.asset_id, a.name AS asset_name, a.line_id, l.site_id, a.machine_type, "
            "split_part(a.line_id, '-', 3) || ' ' || l.process AS line_label "
            "FROM industrial.assets a JOIN industrial.lines l USING (line_id))")


def scope(alias: str = "") -> str:
    """Site, line and machine type filters on columns site_id, line_id and machine_type; empty = all."""
    p = f"{alias}." if alias else ""
    return " AND ".join(f"('${{filter.{name}}}' = '' OR {p}{column} = '${{filter.{name}}}')"
                        for name, column in (("site", "site_id"), ("line", "line_id"), ("type", "machine_type")))


def in_period(day_expr: str) -> str:
    return f"{day_expr} > {AS_OF_DAY} - {PERIOD}"


def oee(where: str = "") -> str:
    """OEE as a ratio of sums over machine_day rows (optionally only rows matching `where`)."""
    f = f" FILTER (WHERE {where})" if where else ""
    return (f"(sum(run_minutes){f}::float8 / nullif(sum(planned_minutes){f}, 0) * sum(produced_units){f}::float8 "
            f"/ nullif(sum(ideal_units){f}, 0) * sum(good_units){f}::float8 / nullif(sum(produced_units){f}, 0))")


def availability(where: str = "") -> str:
    f = f" FILTER (WHERE {where})" if where else ""
    return f"(sum(run_minutes){f}::float8 / nullif(sum(planned_minutes){f}, 0))"


def mtbf(where: str = "") -> str:
    f = f" FILTER (WHERE {where})" if where else ""
    return f"(sum(run_minutes){f} / 60.0 / nullif(sum(breakdowns){f}, 0))::float8"


# OFFSET 0 keeps the filters outside the view: pushed into it they make the planner choose plans 20-50 times slower.
DAYS = f"(SELECT * FROM {FLEET}.machine_day OFFSET 0)"
SUMMARY = f"(SELECT * FROM {FLEET}.machine_summary OFFSET 0)"
SCOPED_DAYS = f"SELECT * FROM {DAYS} machine_day WHERE {scope()}"
PERIOD_DAYS = f"{SCOPED_DAYS} AND {in_period('day')}"


def this_week(alias: str = "") -> str:
    """The last 7 days of the data (day column of `alias`)."""
    return f"{alias + '.' if alias else ''}day > {AS_OF_DAY} - 7"


def last_week(alias: str = "") -> str:
    """The 7 days before this_week."""
    day = f"{alias + '.' if alias else ''}day"
    return f"{day} <= {AS_OF_DAY} - 7 AND {day} > {AS_OF_DAY} - 14"


THIS_WEEK, LAST_WEEK = this_week(), last_week()

SITE_OPTIONS = "SELECT site_id AS value, name AS label FROM industrial.sites ORDER BY site_id"
LINE_OPTIONS = ("SELECT line_id AS value, line_id || ' ' || process AS label FROM industrial.lines "
                "WHERE ('${filter.site}' = '' OR site_id = '${filter.site}') ORDER BY line_id")

PERIOD_SUMMARY = f"""SELECT min(day) AS period_from, max(day) AS period_to, count(DISTINCT day)::int AS days,
       count(DISTINCT asset_id)::int AS machines, sum(records)::int AS records, sum(measurements)::int AS measurements,
       sum(alerts)::int AS alerts, sum(failures)::int AS failures, sum(breakdowns)::int AS breakdowns,
       round(sum(downtime_minutes) / 60.0, 1)::float8 AS downtime_hours,
       round((100 * {oee()})::numeric, 1)::float8 AS oee_pct,
       round((100 * {availability()})::numeric, 1)::float8 AS availability_pct
FROM ({PERIOD_DAYS}) d"""

# Pending decisions at a moment T: rule-made orders created before T and not decided before T.
PENDING_AT = ("(SELECT count(*) FROM industrial.work_orders w JOIN {machines} m USING (asset_id) "
              "LEFT JOIN industrial.work_order_decisions dec USING (work_order_id) "
              "WHERE w.origin = 'rule' AND w.created_at < {t} AND {scope} "
              "AND ((dec.decided_at IS NULL AND w.status = 'proposed') OR dec.decided_at >= {t}))")
OPEN_ALERTS_AT = ("(SELECT count(*) FROM industrial.alerts al JOIN {machines} m USING (asset_id) "
                  "WHERE al.status = 'open' AND al.first_seen < {t} AND {scope})")


def _at(template: str, moment: str) -> str:
    return template.format(machines=MACHINES, t=moment, scope=scope("m"))


# One row per day of the last two weeks: daily values for the sparklines, week figures repeated on every row.
KPI_DAYS = f"""WITH days AS ({SCOPED_DAYS}),
daily AS (
    SELECT day, {availability()} AS availability_day, {oee()} AS oee_day, sum(failures)::int AS failures_day,
           {mtbf()} AS mtbf_day
    FROM days GROUP BY day
),
weeks AS (
    SELECT {availability(THIS_WEEK)} AS availability_7d, {availability(LAST_WEEK)} AS availability_prev_7d,
           {oee(THIS_WEEK)} AS oee_7d, {oee(LAST_WEEK)} AS oee_prev_7d,
           {mtbf(THIS_WEEK)} AS mtbf_7d, {mtbf(LAST_WEEK)} AS mtbf_prev_7d,
           sum(failures) FILTER (WHERE day > {AS_OF_DAY} - 28)::int AS failures_28d,
           sum(failures) FILTER (WHERE {THIS_WEEK})::int AS failures_7d,
           sum(failures) FILTER (WHERE {LAST_WEEK})::int AS failures_prev_7d
    FROM days
),
states AS (
    SELECT {_at(OPEN_ALERTS_AT, AS_OF + " + interval '1 second'")} AS open_alerts_now,
           {_at(OPEN_ALERTS_AT, AS_OF + " - interval '7 days'")} AS open_alerts_week_ago,
           {_at(PENDING_AT, AS_OF + " + interval '1 second'")} AS to_decide_now,
           {_at(PENDING_AT, AS_OF + " - interval '7 days'")} AS to_decide_week_ago
)
SELECT d.day, d.availability_day, d.oee_day, d.failures_day, d.mtbf_day,
       {_at(OPEN_ALERTS_AT, "(d.day + 1)::timestamptz")} AS open_alerts_day,
       {_at(PENDING_AT, "(d.day + 1)::timestamptz")} AS to_decide_day,
       w.*, s.*,
       round((100.0 * (w.failures_7d - w.failures_prev_7d) / nullif(w.failures_prev_7d, 0))::numeric, 1)::float8
           AS failures_week_change_pct
FROM daily d CROSS JOIN weeks w CROSS JOIN states s
WHERE d.day > {AS_OF_DAY} - 12
ORDER BY d.day"""

DAILY_TREND = f"""SELECT day, sum(measurements)::int AS measurements, sum(failures)::int AS failures,
       sum(alerts)::int AS alerts, round(sum(downtime_minutes) / 60.0, 1)::float8 AS downtime_hours
FROM ({PERIOD_DAYS}) d GROUP BY day ORDER BY day"""

# Metric, this week, previous week and whether the change is good news (higher_is_better decides).
WEEK_TABLE = f"""WITH days AS ({SCOPED_DAYS}),
sums AS (
    SELECT sum(measurements) FILTER (WHERE {THIS_WEEK}) AS m1, sum(measurements) FILTER (WHERE {LAST_WEEK}) AS m0,
           sum(rule_hits) FILTER (WHERE {THIS_WEEK}) AS h1, sum(rule_hits) FILTER (WHERE {LAST_WEEK}) AS h0,
           sum(alerts) FILTER (WHERE {THIS_WEEK}) AS a1, sum(alerts) FILTER (WHERE {LAST_WEEK}) AS a0,
           sum(failures) FILTER (WHERE {THIS_WEEK}) AS f1, sum(failures) FILTER (WHERE {LAST_WEEK}) AS f0,
           sum(work_orders_proposed) FILTER (WHERE {THIS_WEEK}) AS p1,
           sum(work_orders_proposed) FILTER (WHERE {LAST_WEEK}) AS p0,
           sum(downtime_minutes) FILTER (WHERE {THIS_WEEK}) / 60.0 AS d1,
           sum(downtime_minutes) FILTER (WHERE {LAST_WEEK}) / 60.0 AS d0,
           sum(produced_units) FILTER (WHERE {THIS_WEEK}) AS u1, sum(produced_units) FILTER (WHERE {LAST_WEEK}) AS u0,
           100 * {availability(THIS_WEEK)} AS v1, 100 * {availability(LAST_WEEK)} AS v0,
           100 * {oee(THIS_WEEK)} AS o1, 100 * {oee(LAST_WEEK)} AS o0, {mtbf(THIS_WEEK)} AS b1, {mtbf(LAST_WEEK)} AS b0
    FROM days
),
metrics AS (
    SELECT v.* FROM sums s CROSS JOIN LATERAL (VALUES
        (1, 'OEE', '%', true, s.o1, s.o0), (2, 'Availability', '%', true, s.v1, s.v0),
        (3, 'MTBF', 'h', true, s.b1, s.b0), (4, 'Produced units (k)', 'units', true, s.u1 / 1000.0, s.u0 / 1000.0),
        (5, 'Downtime', 'h', false, s.d1::float8, s.d0::float8), (6, 'Failures', 'count', false, s.f1::float8, s.f0::float8),
        (7, 'Alerts raised', 'count', false, s.a1::float8, s.a0::float8),
        (8, 'Rule hits', 'count', false, s.h1::float8, s.h0::float8),
        (9, 'Work orders proposed', 'count', false, s.p1::float8, s.p0::float8),
        (10, 'Measurements (k)', 'count', true, s.m1 / 1000.0, s.m0 / 1000.0)
    ) AS v(metric_order, metric, unit, higher_is_better, this_week, previous_week)
)
SELECT metric_order, metric, round(this_week::numeric, 1)::float8 AS this_week,
       round(previous_week::numeric, 1)::float8 AS previous_week,
       round((100 * (this_week - previous_week) / nullif(previous_week, 0))::numeric, 1)::float8 AS change_pct,
       CASE WHEN abs(this_week - previous_week) < 1e-9 OR previous_week IS NULL THEN 'flat'
            WHEN (this_week > previous_week) = higher_is_better THEN 'better' ELSE 'worse' END AS verdict
FROM metrics ORDER BY metric_order"""
