# Replay

`replay.py` re-emits stored measurements in event-time order into `industrial.measurements_stream`.
It writes one committed batch per tick, so dashboards and consumers can watch data arrive.

```sh
make replay                         # 1 hour of event time per second
make replay SPEED=86400 TICK=0.5    # 12 hours of event time per half second
make replay REPLAY_ARGS="--max-ticks 20"
make replay REPLAY_ARGS=--resume     # continue after the last emitted tick
```

- `--speed`: event seconds per wall-clock second. Each tick covers `speed × tick-seconds` of event time.
- Ctrl-C (SIGINT) or SIGTERM ends the replay after the current batch is committed. `--max-ticks` stops early.
- Deterministic: the same data and arguments give the same rows and tick numbers. Only `emitted_at` is
  wall-clock time. Without `--resume` the stream table is cleared first. A resumed run starts after the
  last emitted event time.
- `--no-sleep` emits all ticks at once (used by the tests).
