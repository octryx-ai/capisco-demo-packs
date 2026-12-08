# Changelog

Releases of the demo packs; each pack's `manifest.yaml` carries its own version.

## v0.4.0 (2026-12-08)

- New pack **observability** (0.2.0): monitoring of a fictional online bookshop in Capisco 0.0.6.
  - ClickHouse with the OpenTelemetry tables, a seeded day with a payment outage, and a live feed that can play an
    outage on demand.
  - Application Operations: overview, logs, traces and one trace, with a page time range and an incident workflow.
  - The open-source stack: the same data in Loki, Tempo, Prometheus (24-hour backfill) and OpenSearch. A second
    application, Operations (open source stack), shows it with the same widgets through capisco-modules 0.0.5.
  - Every page in screenshots (README-VIEW), 17 tests, and a CI job with ClickHouse.
- Root README: releases and versions, and how to compare the two stacks side by side.

## v0.3.0 (2026-12-08)

- service-desk:
  - working-time service levels (07:00 to 22:00, Asia/Bangkok; P1 incidents around the clock), with "Working time
    left" and "Working time used";
  - the mail server password is kept in `data/mail/password` and never printed.

Earlier releases: see the [tags](https://github.com/octryx-ai/capisco-demo-packs/tags).
