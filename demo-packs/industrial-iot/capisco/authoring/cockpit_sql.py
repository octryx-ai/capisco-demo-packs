"""SQL of the Control room, Reliability analysis and Maintenance plan queries: site, line, machine type and period

"Now" is the last record of the demo data (industrial_cockpit.clock); the period counts whole UTC days back from it.
"""
from __future__ import annotations

import re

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


_TYPE_CLAUSE = re.compile(r"\('\$\{filter\.type\}' = '' OR (\w+\.)?machine_type = '\$\{filter\.type\}'\)")


def with_machine_pick(sql: str) -> str:
    """Adds the control room's cross-filter (a machine clicked in the plant hierarchy) to every scope() of `sql`."""
    return _TYPE_CLAUSE.sub(lambda m: m.group(0) + " AND ('${filter.cf.asset_id}' = '' OR "
                            + (m.group(1) or "") + "asset_id = '${filter.cf.asset_id}')", sql)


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

PERFORMANCE_TREND = f"""SELECT day, {availability()} AS availability_day, {oee()} AS oee_day
FROM ({SCOPED_DAYS}) d WHERE day > {AS_OF_DAY} - 12 GROUP BY day ORDER BY day"""

# Display targets of the control room, not rule thresholds or changes to the simulated plant: (watch, goal) per part
# of OEE over the last 7 days.
OEE_TARGETS = (("Availability", "sum(run_minutes)::float8 / nullif(sum(planned_minutes), 0)", 0.90, 0.95),
               ("Performance", "sum(produced_units)::float8 / nullif(sum(ideal_units), 0)", 0.85, 0.92),
               ("Quality", "sum(good_units)::float8 / nullif(sum(produced_units), 0)", 0.95, 0.98),
               ("OEE", oee(), 0.75, 0.85))
_OBSERVED = ", ".join(f"{expr} AS v{i}" for i, (_, expr, _, _) in enumerate(OEE_TARGETS))
_TARGET_ROWS = ",\n    ".join(f"({i + 1}, '{label}', v{i}, {watch}, {goal}, 1.0)"
                              for i, (label, _, watch, goal) in enumerate(OEE_TARGETS))
HEALTH_TARGETS = f"""WITH observed AS (SELECT {_OBSERVED}
    FROM ({SCOPED_DAYS}) d WHERE {THIS_WEEK})
SELECT v.* FROM observed CROSS JOIN LATERAL (VALUES
    {_TARGET_ROWS}
) AS v(position, metric, actual, watch, goal, ceiling)
WHERE actual IS NOT NULL ORDER BY position"""

# Plant hierarchy of the control room: site -> line -> machine, sized by rule hits in the period (+1 keeps every
# machine visible). A click on a machine sets the cross-filter cf.asset_id.
PLANT_TREE = f"""SELECT s.site_name, split_part(s.line_id, '-', 3) || ' ' || l.process AS line_label, s.asset_id,
       coalesce(sum(d.rule_hits), 0)::int + 1 AS exposure
FROM {SUMMARY} s JOIN industrial.lines l ON l.line_id = s.line_id
LEFT JOIN {DAYS} d ON d.asset_id = s.asset_id AND {in_period('d.day')}
WHERE {scope('s')}
GROUP BY s.site_name, s.line_id, l.process, s.asset_id ORDER BY s.site_name, s.line_id, s.asset_id"""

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
