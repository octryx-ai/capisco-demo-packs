"""Re-emits stored measurements in event-time order into measurements_stream, one committed batch per tick.

Usage: python3 replay/replay.py [--speed 3600] [--tick-seconds 1] [--max-ticks N] [--no-sleep] [--resume]
"""
from __future__ import annotations

import argparse
import signal
import sys
import time
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipelines"))

from db_connection import connect  # noqa: E402

EMIT_TICK_SQL = """
INSERT INTO industrial.measurements_stream (measurement_id, replay_tick, sensor_id, event_time, value, source)
SELECT measurement_id, %(tick)s, sensor_id, event_time, value, source
FROM industrial.measurements
WHERE event_time > %(after)s AND event_time <= %(until)s
ORDER BY event_time, measurement_id
"""


class StopFlag:
    """Set by SIGINT or SIGTERM; the replay finishes and commits the current tick, then stops."""

    def __init__(self):
        self.stopped = False

    def install(self) -> None:
        for signum in (signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, self.stop)

    def stop(self, *_):
        self.stopped = True


def event_span(speed: float, tick_seconds: float) -> timedelta:
    """Event time covered by one tick: speed is event seconds per wall-clock second."""
    if speed <= 0 or tick_seconds <= 0:
        raise ValueError("speed and tick seconds must be positive")
    return timedelta(seconds=speed * tick_seconds)


def starting_point(cursor, resume: bool) -> tuple:
    """Returns (next tick, last emitted event time, last stored event time); clears the stream unless resuming."""
    cursor.execute("SELECT min(event_time), max(event_time) FROM industrial.measurements")
    first, last = cursor.fetchone()
    if first is None:
        raise ValueError("industrial.measurements is empty; run load.py first")
    if resume:
        cursor.execute("SELECT max(replay_tick), max(event_time) FROM industrial.measurements_stream")
        tick, emitted = cursor.fetchone()
        if tick is not None:
            return tick + 1, emitted, last
    cursor.execute("TRUNCATE industrial.measurements_stream")
    return 0, first - timedelta(microseconds=1), last


def wait_until(deadline: float, stop: StopFlag) -> None:
    while not stop.stopped and time.monotonic() < deadline:
        time.sleep(min(0.1, max(0.0, deadline - time.monotonic())))


def replay(connection, span: timedelta, tick_seconds: float, max_ticks=None, sleep=True, resume=False,
           stop: StopFlag = None, until=None) -> dict:
    """Emits ticks until the data, max_ticks, until or a stop signal ends the replay; returns a summary."""
    stop = stop or StopFlag()
    with connection.cursor() as cursor:
        tick, after, last = starting_point(cursor, resume)
        connection.commit()
        end = min(last, until) if until else last
        started, emitted_ticks, rows = time.monotonic(), 0, 0
        while after < end and not stop.stopped and (max_ticks is None or emitted_ticks < max_ticks):
            bound = min(after + span, end)
            cursor.execute(EMIT_TICK_SQL, {"tick": tick, "after": after, "until": bound})
            rows += cursor.rowcount
            connection.commit()
            tick, after, emitted_ticks = tick + 1, bound, emitted_ticks + 1
            if sleep:
                wait_until(started + emitted_ticks * tick_seconds, stop)
    return {"ticks": emitted_ticks, "rows": rows, "next_tick": tick, "emitted_until": after,
            "finished": after >= end, "stopped": stop.stopped}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--speed", type=float, default=3600.0, help="event seconds per wall-clock second")
    parser.add_argument("--tick-seconds", type=float, default=1.0, help="wall-clock seconds per batch")
    parser.add_argument("--max-ticks", type=int, help="stop after this many ticks")
    parser.add_argument("--no-sleep", action="store_true", help="emit all ticks without waiting")
    parser.add_argument("--resume", action="store_true", help="continue after the last emitted tick")
    args = parser.parse_args(argv)
    stop = StopFlag()
    stop.install()
    try:
        span = event_span(args.speed, args.tick_seconds)
        with connect() as connection:
            summary = replay(connection, span, args.tick_seconds, args.max_ticks, not args.no_sleep,
                             args.resume, stop)
    except ValueError as error:
        parser.error(str(error))
    state = "finished" if summary["finished"] else ("stopped" if summary["stopped"] else "paused")
    print(f"{state}: {summary['ticks']} ticks, {summary['rows']} measurements, event time up to "
          f"{summary['emitted_until'].isoformat()}; next tick {summary['next_tick']} (use --resume to continue)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
