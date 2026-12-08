# Data licences: observability pack

The pack uses no external dataset and calls no public service. Every row is generated locally by the pack's own code
with a fixed seed (`pipelines/generate.py`); the live feed (`pipelines/live.py`) uses the same code with the clock.
`redistribution: disabled` applies anyway: do not publish generated files or database dumps from here.

| Dataset | Source | Licence | Status | Acquisition |
|---|---|---|---|---|
| Synthetic shop telemetry | `pipelines/generate.py` (seed 42) | Apache-2.0 generator; output made locally | not_applicable | generated |

## What is generated

| Data | Table | How |
|---|---|---|
| Log lines | `otel_logs` | requests of the web frontend, orders placed or failed, payment results, slow catalog queries, a stock cache refresh every 15 minutes |
| Spans | `otel_traces` | one trace per request: browse (frontend, catalog, database, inventory) or checkout (frontend, checkout, inventory, payment with its provider call, shipping) |
| Gauges | `otel_metrics_gauge` | `process.cpu.utilization` per service and shop, every minute |
| Sums | `otel_metrics_sum` | `http.server.requests` per service, shop and outcome, every minute |

Shoppers follow a daily curve (busy evenings, quiet nights, UTC). The EU shop's payment provider times out for 40
minutes at 17:40 UTC on the last evening that ended at least an hour before the end of the data. Order numbers, book
numbers and host names are made up; addresses use the reserved domain `.example`.
