# External services of the digital-banking pack

Two small HTTP services stand in for the systems a bank's operations tool talks to. They are Python standard
library only, start in a second, and serve the same seeded world the pipelines load into PostgreSQL. Every change
(a payment, a card freeze, a fault) lives in memory: restarting a service returns it to the seed.

| Service | Default address | Contract | What it does |
|---|---|---|---|
| Ledger API (`ledger_api.py`) | `http://127.0.0.1:55441` | [`openapi/ledger-api.yaml`](openapi/ledger-api.yaml) | Customers, accounts with booked and available balance, transactions, cards with freeze and unfreeze, saved payees, standing orders, payments with an idempotency key, synthetic exchange rates |
| Risk check API (`risk_api.py`) | `http://127.0.0.1:55442` | [`openapi/risk-api.yaml`](openapi/risk-api.yaml) | Payee name check (match, close match, no match, unknown) and a payment risk score with band and recommendation (release, review, block) |

```sh
make mocks          # starts both in the background; keys in data/mocks/keys.env (created once, mode 600)
make mocks-status
make mocks-stop     # stops them by their recorded process ids
```

Settings: `MOCK_HOST` (address to listen on, default `127.0.0.1`), `LEDGER_API_PORT`, `RISK_API_PORT`,
`LEDGER_API_KEY`, `RISK_API_KEY` (else random keys in `data/mocks/keys.env`), and `MOCK_ARGS` for both services,
for example `MOCK_ARGS="--latency-scale 3 --error-rate 0.02"`. Run one service in the foreground with
`LEDGER_API_KEY=... python services/ledger_api.py --help`.

## Behaviour

- **API key.** Every `/v1/...` call needs the header `X-API-Key`; a missing or wrong key answers 401.
  `/openapi.yaml` is open, so Capisco's OpenAPI import can read it.
- **Rate limit.** A token bucket per service: 25 requests per second, bursts up to 60 (`--rate-limit`, `--burst`).
  Above it the service answers 429 with `Retry-After: 1`.
- **Latency.** Each operation waits a seeded, log-normal time around its median (reads 30-80 ms, payments
  140 ms), scaled by `--latency-scale`.
- **Errors.** `{"error": code, "message": text, "requestId": id}`. Payments answer 422 for `insufficient_funds`,
  `currency_mismatch`, `account_blocked` or `invalid_iban` (wrong check digits), 409 for `idempotency_conflict`.
- **Idempotency.** `POST /v1/payments` needs an idempotency key, in the body (`idempotencyKey`) or the header
  `Idempotency-Key`. The same key with the same payment answers the first result again (`idempotentReplay: true`,
  status 200, nothing booked twice); the same key with a different payment answers 409. Keys are kept 24 hours.
- **Card changes** are idempotent too: freezing a frozen card answers `changed: false`.

## Faults and the call journal

Each service has operations endpoints (tag "Operations (simulation)"), which never fail themselves:

| Endpoint | Answer |
|---|---|
| `GET /v1/ops/health` | `ok`, `degraded` or `down`, the active fault, calls, failures and p95 latency of the last 15 minutes |
| `GET /v1/ops/stats?windowMinutes=15` | Calls, failures, error rate, p50 and p95 latency per operation |
| `GET /v1/ops/requests?outcome=failed&limit=200` | The journal: the last 2,000 calls the service received with operation, status, outcome, latency, idempotency key, replay flag and the fault that hit it |
| `GET /v1/ops/faults`, `POST /v1/ops/faults` | The active fault; set one with `mode`, `rate` (share of calls, default 1), `extraLatencyMs`, `operation` (one operationId) and `durationSeconds` (default 120) |

| Fault mode | Effect |
|---|---|
| `errors` | 503 for the given share of calls |
| `slow` | adds `extraLatencyMs` (default 1,500 ms) |
| `timeouts` | waits `--timeout-seconds` (12 s, longer than Capisco's 10 s client limit), then 504 |
| `rate_limit` | 1 request per second |
| `lost_response` | a write is done, but its answer is lost (503); a replay with the same idempotency key is answered normally |
| `none` | switches the fault off |

`--fault <mode>` sets a fault from the start (for one hour), `--error-rate 0.02` adds random 503 answers at all times.

## Reaching the services from Capisco

Capisco checks every outbound address against its egress policy (Capisco README, "Outbound HTTP"). By default only
public https hosts are allowed; loopback (`127.0.0.1`) is never reachable, private networks only when allowed. For
these mocks there are two ways; the pack's [Capisco README](../capisco/README.md#egress-policy) has the details.

- **Mocks on a private address** (recommended): `MOCK_HOST=<private address> make mocks`, and Capisco started with
  `CONNECTOR_POLICY_JSON='{"allowedHosts":["<private address>"]}'`, which allows exactly that host.
- **Mocks on this machine at 127.0.0.1** (a single-laptop demo only): Capisco started with
  `--app.connectors.test-loopback-enabled=true`.
