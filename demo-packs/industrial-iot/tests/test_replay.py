"""Checks the replay: tick span, event-time order, determinism, resuming and stopping."""
from __future__ import annotations

from datetime import timedelta

import pytest

import replay


def test_event_span_scales_with_speed():
    assert replay.event_span(3600, 0.5) == timedelta(minutes=30)
    with pytest.raises(ValueError):
        replay.event_span(0, 1)


def stream_rows(connection):
    with connection.cursor() as cursor:
        cursor.execute("SELECT replay_tick, measurement_id, event_time FROM industrial.measurements_stream "
                       "ORDER BY replay_tick, event_time, measurement_id")
        return cursor.fetchall()


def run_replay(**options):
    from db_connection import connect

    with connect() as connection:
        return replay.replay(connection, timedelta(hours=6), tick_seconds=0.0, sleep=False, **options)


def test_replay_emits_every_measurement_in_event_time_order(demo_db, loaded_fallback):
    summary = run_replay()
    rows = stream_rows(demo_db)
    assert summary["finished"] and summary["rows"] == len(rows) == 50_000
    times = [row[2] for row in rows]
    assert times == sorted(times)
    assert summary["ticks"] == rows[-1][0] + 1
    run_replay()
    assert stream_rows(demo_db) == rows


def test_replay_resumes_without_duplicates(demo_db, loaded_fallback):
    first = run_replay(max_ticks=10)
    assert not first["finished"] and first["ticks"] == 10
    second = run_replay(resume=True)
    assert second["finished"] and first["rows"] + second["rows"] == 50_000
    with demo_db.cursor() as cursor:
        cursor.execute("SELECT count(DISTINCT measurement_id) FROM industrial.measurements_stream")
        assert cursor.fetchone()[0] == 50_000


def test_stop_signal_ends_the_replay_after_the_current_tick(demo_db, loaded_fallback):
    flag = replay.StopFlag()
    flag.stop()
    summary = run_replay(stop=flag)
    assert summary["stopped"] and summary["ticks"] == 0 and not stream_rows(demo_db)
