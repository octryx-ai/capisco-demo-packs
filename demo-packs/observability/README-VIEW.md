# Observability: every page

Screenshots of the Operations application of this pack on Capisco, taken with the live feed running and a payment
outage in the EU shop. Install and commands: [README.md](README.md).

## Overview

Values for the whole range, then request rate (stacked), failed calls with a 5 % line, p95 latency and CPU per
service with legend tables. The crosshair follows the pointer in every chart at once.

![Overview with the shared crosshair](docs/screenshots/01-overview.webp)

The service map colours calls by their error rate; the latest errors and warnings open their trace in a side window;
failed requests from the metric `http.server.requests` as stacked bars.

![Service map, errors and the metric](docs/screenshots/02-overview-map.webp)

Dragging across a chart sets the page's time range: every panel shows the same 90 minutes, the header shows the range.

![Zoomed into a range](docs/screenshots/03-zoom.webp)

## Logs

The search line suggests fields and then their values with counts.

![Search suggestions](docs/screenshots/04-log-search.webp)

`severity:ERROR` with a line opened: its fields, the lines around it and its trace as a waterfall.

![A log line with its trace](docs/screenshots/05-log-line-trace.webp)

**Open incident** starts the workflow with the line; its answer comes back to the viewer.

![The incident workflow's answer](docs/screenshots/09-incident.webp)

## Traces

Durations over time as points, errors in red; the list with duration bars; one trace in a side window.

![Traces](docs/screenshots/06-traces.webp)

## Trace

One trace from a link (`?trace=<id>`), with its spans and its log lines.

![A trace page](docs/screenshots/10-trace.webp)

![The log lines of the trace](docs/screenshots/11-trace-logs.webp)

## Tenants and dark mode

Signed in as `ops.eu`: only the EU shop, with the outage running live at the right edge.

![The EU user's overview](docs/screenshots/07-eu-user.webp)

![Dark mode](docs/screenshots/08-dark.webp)
