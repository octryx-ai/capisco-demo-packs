"""Checks the operations layer and the cockpit views on a loaded database (fallback quickstart, seed 42)."""
from __future__ import annotations

import pytest

from conftest import PACK_DIR

COCKPIT_SQL = ("cockpit_kpis.sql", "cockpit_overview.sql", "cockpit_health.sql", "cockpit_quality.sql",
               "machine_360.sql", "cockpit_machine_day.sql")
OPERATIONS_TABLES = ("work_order_decisions", "downtime_events", "hourly_downtime", "production_hours")


@pytest.fixture(scope="module")
def cockpit(demo_db, loaded_fallback):
    import operations
    from run_sql import run_file

    summary = operations.run(42)
    for name in COCKPIT_SQL:
        run_file(PACK_DIR / "pipelines" / name)
    return summary


def rows(demo_db, sql: str, *args) -> list:
    with demo_db.cursor() as cursor:
        cursor.execute(sql, args)
        return cursor.fetchall()


def fingerprint(demo_db) -> dict:
    prints = {}
    for table in OPERATIONS_TABLES:
        prints[table] = rows(demo_db, "SELECT md5(string_agg(t::text, '|' ORDER BY t::text)) "
                                      f"FROM industrial.{table} t")
    prints["rule_orders"] = rows(demo_db, "SELECT md5(string_agg(t::text, '|' ORDER BY t::text)) "
                                          "FROM industrial.work_orders t WHERE origin = 'rule'")
    return prints


def test_every_cockpit_view_returns_rows(demo_db, cockpit):
    views = [r[0] for r in rows(demo_db, "SELECT viewname FROM pg_views WHERE schemaname = 'industrial_cockpit'")]
    assert len(views) >= 40
    empty = [v for v in views if rows(demo_db, f"SELECT count(*) FROM industrial_cockpit.{v}")[0][0] == 0]
    assert empty == []


def test_operations_are_deterministic(demo_db, cockpit):
    import operations

    first = fingerprint(demo_db)
    operations.run(42)
    assert fingerprint(demo_db) == first
    operations.run(7)
    assert fingerprint(demo_db) != first
    operations.run(42)
    assert fingerprint(demo_db) == first


def test_oee_lies_in_unit_interval_and_equals_its_parts(demo_db, cockpit):
    found = rows(demo_db, "SELECT grain, availability, performance, quality, oee FROM industrial_cockpit.oee_rollup")
    assert {r[0] for r in found} == {"machine_day", "line_day", "site_day", "fleet_day", "site_shift", "shift",
                                     "machine", "line", "site", "machine_type", "fleet"}
    for grain, availability, performance, quality, oee in found:
        assert 0 <= oee <= 1, grain
        for part in (availability, performance, quality):
            assert part is None or 0 <= part <= 1, grain
        if None not in (availability, performance, quality):
            assert oee == pytest.approx(availability * performance * quality, abs=1e-12)
    fleet = rows(demo_db, "SELECT oee FROM industrial_cockpit.segments WHERE segment_kind = 'site'")
    assert all(0 < r[0] < 1 for r in fleet)


def test_downtime_exists_only_where_a_cause_exists(demo_db, cockpit):
    assert rows(demo_db, """
        SELECT count(*) FROM industrial.production_hours p
        LEFT JOIN (SELECT asset_id, hour_start, sum(minutes) AS m FROM industrial.hourly_downtime GROUP BY 1, 2) h
             USING (asset_id, hour_start)
        WHERE p.downtime_minutes <> coalesce(h.m, 0)""")[0][0] == 0
    assert rows(demo_db, """
        SELECT count(*) FROM industrial.hourly_downtime h JOIN industrial.downtime_events e USING (downtime_event_id)
        WHERE e.started_at >= h.hour_start + interval '1 hour' OR e.ended_at <= h.hour_start""")[0][0] == 0
    # Failure downtime starts at a failure of the same machine; maintenance downtime matches its event.
    assert rows(demo_db, """
        SELECT count(*) FROM industrial.downtime_events e
        WHERE (e.reason = 'failure' AND NOT EXISTS (SELECT 1 FROM industrial.failures f
                   WHERE f.record_id = e.failure_record_id AND f.asset_id = e.asset_id AND f.event_time = e.started_at))
           OR (e.reason IN ('failure', 'planned_maintenance') AND NOT EXISTS (
                   SELECT 1 FROM industrial.maintenance_events m WHERE m.event_id = e.maintenance_event_id
                   AND m.asset_id = e.asset_id AND m.started_at = e.started_at
                   AND e.ended_at = m.started_at + m.downtime_minutes * interval '1 minute'))""")[0][0] == 0
    # Every failure record stops its machine.
    assert rows(demo_db, """
        SELECT count(DISTINCT f.record_id) FROM industrial.failures f
        WHERE NOT EXISTS (SELECT 1 FROM industrial.downtime_events e WHERE e.failure_record_id = f.record_id)
    """)[0][0] == 0
    reasons = {r[0] for r in rows(demo_db, "SELECT DISTINCT reason FROM industrial.hourly_downtime")}
    assert reasons == {"failure", "planned_maintenance", "changeover", "idle"}


def test_funnel_is_monotonic_and_decisions_follow_the_proposals(demo_db, cockpit):
    funnel = rows(demo_db, "SELECT stage, items FROM industrial_cockpit.alert_funnel ORDER BY stage_order")
    assert [s for s, _ in funnel] == ["anomalies", "alerts", "proposed", "approved", "done"]
    counts = [n for _, n in funnel]
    assert counts == sorted(counts, reverse=True) and counts[-1] > 0
    statuses = dict(rows(demo_db, "SELECT status, count(*) FROM industrial.work_orders WHERE origin = 'rule' "
                                  "GROUP BY status"))
    assert statuses["proposed"] > 0 and statuses["rejected"] > 0 and statuses["completed"] > 0
    late = rows(demo_db, """
        SELECT count(*) FROM industrial.work_order_decisions d JOIN industrial.work_orders w USING (work_order_id)
        WHERE d.decided_at < w.created_at OR d.decided_at > (SELECT as_of FROM industrial_cockpit.clock)""")
    assert late[0][0] == 0
    open_recent = rows(demo_db, """
        SELECT count(*) FROM industrial.work_orders w, industrial_cockpit.clock c
        WHERE w.origin = 'rule' AND w.created_at > c.as_of - interval '4 days' AND w.status <> 'proposed'""")
    assert open_recent[0][0] == 0


def test_rule_confusion_at_alert_threshold_equals_rule_metrics(demo_db, cockpit):
    mismatches = rows(demo_db, """
        SELECT m.rule_id, m.split FROM industrial.rule_metrics m
        JOIN industrial_cockpit.rule_confusion c ON c.rule_id = m.rule_id AND c.split = m.split AND c.threshold = 0.7
        WHERE (c.true_positives, c.false_positives, c.false_negatives)
              <> (m.true_positives, m.false_positives, m.false_negatives)""")
    assert mismatches == []
    assert rows(demo_db, "SELECT count(DISTINCT threshold) FROM industrial_cockpit.rule_confusion")[0][0] == 3


def test_machine_360_covers_every_machine(demo_db, cockpit):
    for view in ("machine_summary", "machine_reasons", "machine_timeline", "machine_radar", "machine_reference"):
        assert rows(demo_db, f"SELECT count(DISTINCT asset_id) FROM industrial_cockpit.{view}")[0][0] == 30, view
    kinds = {r[0] for r in rows(demo_db, "SELECT DISTINCT event_kind FROM industrial_cockpit.machine_timeline")}
    assert kinds == {"anomaly", "failure", "alert", "work_order", "decision", "maintenance", "downtime"}
    radar = rows(demo_db, "SELECT min(machine_normalised), max(machine_normalised) "
                          "FROM industrial_cockpit.machine_radar")
    assert radar[0] == (0.0, 1.0)
