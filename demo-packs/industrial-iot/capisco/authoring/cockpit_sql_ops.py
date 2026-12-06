"""SQL of the cockpit's Rule quality, Maintenance and Segments tabs."""
from __future__ import annotations

from cockpit_sql import AS_OF_DAY, FLEET, MACHINES, PERIOD_DAYS, availability, in_period, mtbf, oee, scope

SCOPED_MACHINES = f"(SELECT * FROM {MACHINES} m WHERE {scope('m')})"
OPEN_STATUSES = "('proposed', 'approved', 'planned', 'in_progress')"


def utc_day(column: str) -> str:
    return f"({column} AT TIME ZONE 'UTC')::date"


# --- Rule quality (whole fleet: the rule metrics are not split by site, line or type) ---
THRESHOLDS = f"""SELECT CASE WHEN failure_mode = 'ANY' THEN 'Any failure' ELSE failure_mode || ' rule' END AS rule, rule_id, failure_mode,
       'risk >= ' || to_char(threshold, 'FM0.0') AS threshold_label, threshold::float8 AS threshold,
       true_positives::int AS true_positives, false_positives::int AS false_positives,
       false_negatives::int AS false_negatives, true_negatives::int AS true_negatives,
       round(precision::numeric, 3)::float8 AS precision, round(recall::numeric, 3)::float8 AS recall
FROM {FLEET}.rule_confusion WHERE split = '${{filter.split}}'
ORDER BY rule_id = 'ANY-FAILURE-RULE', rule_id, threshold"""

# Every record of the chosen split with the highest failure-rule risk and whether AI4I labels a failure on it.
SPLIT_SCORES = f"""SELECT r.failure_risk::float8 AS risk,
       CASE WHEN EXISTS (SELECT 1 FROM industrial.failures f WHERE f.record_id = r.record_id) THEN 1 ELSE 0 END AS failed
FROM {FLEET}.record_risk r
CROSS JOIN (SELECT DISTINCT split_from, split_to FROM industrial.rule_metrics WHERE split = '${{filter.split}}') h
WHERE r.event_time >= h.split_from AND r.event_time <= h.split_to"""

# --- Maintenance ---
# One row per machine, a bar per order from creation to its due date; only approved, planned or running work that
# is due from a week before the demo clock on (the plan window, independent of the period filter).
MAINTENANCE_PLAN = f"""SELECT w.asset_id || ' · ' || m.line_label AS task, replace(w.kind, '_', ' ') AS kind,
       s.name AS site, replace(w.status, '_', ' ') AS status, w.created_at, w.due_at, w.work_order_id
FROM industrial.work_orders w JOIN {MACHINES} m USING (asset_id)
JOIN industrial.sites s USING (site_id)
WHERE {scope('m')} AND w.status IN ('planned', 'in_progress', 'approved')
  AND w.due_at IS NOT NULL AND w.due_at >= {AS_OF_DAY} - 7
ORDER BY s.name, w.asset_id, w.created_at"""

MAINTENANCE_KPIS = f"""WITH m AS {SCOPED_MACHINES},
open_orders AS (
    SELECT w.status, extract(epoch FROM c.as_of - w.created_at) / 3600 AS age_hours
    FROM industrial.work_orders w JOIN m USING (asset_id) CROSS JOIN {FLEET}.clock c
    WHERE w.created_at <= c.as_of AND w.status IN {OPEN_STATUSES}
),
decided AS (
    SELECT d.lead_time_hours, d.decision FROM industrial.work_order_decisions d
    JOIN industrial.work_orders w USING (work_order_id) JOIN m USING (asset_id)
    WHERE {in_period(utc_day('d.decided_at'))}
),
done AS (
    SELECT e.downtime_minutes FROM industrial.maintenance_events e JOIN m USING (asset_id)
    WHERE {in_period(utc_day('e.started_at'))}
)
SELECT (SELECT count(*) FROM open_orders)::int AS open_orders,
       (SELECT count(*) FROM open_orders WHERE status = 'proposed')::int AS to_decide,
       (SELECT round(avg(age_hours)::numeric, 1) FROM open_orders)::float8 AS avg_open_age_hours,
       (SELECT round((percentile_cont(0.5) WITHIN GROUP (ORDER BY lead_time_hours))::numeric, 1) FROM decided)::float8
           AS median_decision_hours,
       (SELECT round(100.0 * count(*) FILTER (WHERE decision = 'approved') / nullif(count(*), 0), 1) FROM decided)::float8
           AS approval_rate_pct,
       (SELECT count(*) FROM done)::int AS maintenance_events,
       (SELECT round(sum(downtime_minutes) / 60.0, 1) FROM done)::float8 AS maintenance_hours"""

BACKLOG = f"""WITH buckets (bucket_order, age_bucket, from_days, to_days) AS (
    VALUES (1, '< 1 d', 0, 1), (2, '1-3 d', 1, 3), (3, '3-7 d', 3, 7), (4, '7-14 d', 7, 14), (5, '> 14 d', 14, NULL)
),
statuses (status_order, status) AS (VALUES (1, 'proposed'), (2, 'approved'), (3, 'planned'), (4, 'in_progress')),
open_orders AS (
    SELECT w.status, extract(epoch FROM c.as_of - w.created_at) / 86400 AS age_days
    FROM industrial.work_orders w JOIN {SCOPED_MACHINES} m USING (asset_id) CROSS JOIN {FLEET}.clock c
    WHERE w.created_at <= c.as_of AND w.status IN {OPEN_STATUSES}
)
SELECT b.bucket_order, b.age_bucket, s.status_order, replace(s.status, '_', ' ') AS status,
       count(o.status)::int AS work_orders
FROM buckets b CROSS JOIN statuses s
LEFT JOIN open_orders o ON o.status = s.status AND o.age_days >= b.from_days
     AND (b.to_days IS NULL OR o.age_days < b.to_days)
GROUP BY b.bucket_order, b.age_bucket, s.status_order, s.status"""

# One column per status, so every status keeps its colour (ORDER_STATUSES) whatever the filter leaves.
ORDER_STATUSES = (("proposed", "Proposed", "#3b6fb6"), ("approved", "Approved", "#3f8f6b"),
                  ("rejected", "Rejected", "#c0392b"), ("planned", "Planned", "#9db8d9"),
                  ("in_progress", "In progress", "#e0b13a"), ("completed", "Completed", "#8a94a3"))
ORDERS_DAILY = f"""SELECT {utc_day('w.created_at')} AS day,
       {", ".join(f"count(*) FILTER (WHERE w.status = '{s}')::int AS {s}" for s, _, _ in ORDER_STATUSES)}
FROM industrial.work_orders w JOIN {SCOPED_MACHINES} m USING (asset_id)
WHERE w.created_at <= (SELECT as_of FROM {FLEET}.clock) AND {in_period(utc_day('w.created_at'))}
GROUP BY 1 ORDER BY 1"""

# People are filtered by their home site only; line and type do not apply to a person.
APPROVERS = f"""SELECT a.name || ' (' || coalesce(a.site_id, 'demo') || ')' AS person, a.approved::int AS approved,
       a.rejected::int AS rejected, a.avg_lead_time_hours::float8 AS avg_lead_time_hours
FROM {FLEET}.approvals_by_technician a
WHERE ('${{filter.site}}' = '' OR a.site_id = '${{filter.site}}')
ORDER BY a.decisions DESC, a.name LIMIT 12"""

MAINTENANCE_EVENTS = f"""SELECT e.started_at, e.asset_id, m.asset_name, m.line_label, replace(e.action, '_', ' ') AS action,
       e.downtime_minutes, coalesce(p.name, '-') AS technician, e.crew, e.work_order_id, w.origin,
       e.failure_record_id
FROM industrial.maintenance_events e JOIN {SCOPED_MACHINES} m USING (asset_id)
JOIN industrial.work_orders w USING (work_order_id)
LEFT JOIN industrial.people p ON p.person_id = e.technician_id
WHERE e.started_at <= (SELECT as_of FROM {FLEET}.clock) AND {in_period(utc_day('e.started_at'))}
ORDER BY e.started_at DESC"""


# --- Segments ---
def segment(key: str, order: str) -> str:
    """One row per segment over the filtered period; ratios are ratios of sums."""
    return f"""SELECT {key} AS segment, count(DISTINCT d.asset_id)::int AS machines,
       round((100 * {oee()})::numeric, 1)::float8 AS oee_pct,
       round((100 * {availability()})::numeric, 1)::float8 AS availability_pct,
       round({mtbf()}::numeric, 1)::float8 AS mtbf_hours,
       round((sum(repair_minutes) / nullif(sum(breakdowns), 0))::numeric, 0)::float8 AS mttr_minutes,
       sum(alerts)::int AS alerts, sum(failures)::int AS failures,
       round(1000.0 * sum(failures) / nullif(sum(records), 0), 1)::float8 AS failures_per_1000_records,
       round(sum(downtime_minutes) / 60.0, 0)::int AS downtime_hours, sum(produced_units)::int AS produced_units
FROM ({PERIOD_DAYS}) d JOIN industrial.lines l USING (line_id) JOIN industrial.sites s ON s.site_id = d.site_id
GROUP BY {key}, {order} ORDER BY {order}"""


SEGMENT_SITE = segment("s.name", "d.site_id")
SEGMENT_LINE = segment("d.line_id || ' ' || l.process", "d.line_id")
SEGMENT_TYPE = segment("'Type ' || d.machine_type", "d.machine_type")
SEGMENT_PRODUCT = segment("'Product ' || d.product_type", "d.product_type")
