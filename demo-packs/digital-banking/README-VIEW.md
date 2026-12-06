# Digital Banking: the pack at a glance

A back office for a fictional bank that works through external services: a core-banking service and a risk service, both shipped with the pack. Every view below comes from a fresh install of this pack on an empty Capisco, with the pack's own data.

Setup, data sources and the steps to build it yourself are in the [README](README.md).

## Contents

- [Service map](#service-map)
- [Service map during a fault](#service-map-during-a-fault)
- [Service node](#service-node)
- [Service health](#service-health)
- [Service calls](#service-calls)
- [Customer 360](#customer-360)
- [Customer 360: cards](#customer-360-cards)
- [Customer 360: payees and standing orders](#customer-360-payees-and-standing-orders)
- [Customer 360: payments](#customer-360-payments)
- [Customer picker](#customer-picker)
- [Payment desk](#payment-desk)
- [Payment picker](#payment-picker)
- [Release by a second person](#release-by-a-second-person)
- [Payments](#payments)
- [Cards](#cards)
- [Card actions](#card-actions)
- [Standing orders](#standing-orders)

## Service map

Capisco, its REST connectors and the services they call, with live status.

![Service map](docs/screenshots/01-service-map.webp)

## Service map during a fault

The same map while the core-banking service returns errors.

![Service map during a fault](docs/screenshots/18-service-map-fault.webp)

## Service node

Clicking a node shows its status and failed calls, with a link to Customer 360.

![Service node](docs/screenshots/16-service-node.webp)

## Service health

Calls, failures and latency per operation, with switches to inject faults.

![Service health](docs/screenshots/04-service-health.webp)

## Service calls

Every call with status, latency, fault and idempotency key.

![Service calls](docs/screenshots/09-service-calls.webp)

## Customer 360

Profile, live balances from the core-banking service, relationships and cards.

![Customer 360](docs/screenshots/05-customer-360.webp)

## Customer 360: cards

Card register with freeze and unfreeze, each a workflow.

![Customer 360: cards](docs/screenshots/11-customer-card-register.webp)

## Customer 360: payees and standing orders

Saved payees and standing orders of the customer.

![Customer 360: payees and standing orders](docs/screenshots/12-customer-payees-orders.webp)

## Customer 360: payments

Payments of the customer with their risk result.

![Customer 360: payments](docs/screenshots/13-customer-payments.webp)

## Customer picker

Search for a customer to open.

![Customer picker](docs/screenshots/14-customer-picker.webp)

## Payment desk

Guided payment: name check, risk check, then booking with an idempotency key.

![Payment desk](docs/screenshots/07-payment-desk.webp)

## Payment picker

The payment desk starts by picking the customer.

![Payment picker](docs/screenshots/15-payment-picker.webp)

## Release by a second person

A risky payment waits for a second person; the summary comes from the risk check.

![Release by a second person](docs/screenshots/08-second-person.webp)

## Payments

Payment volume, risk bands, reviews and rejections.

![Payments](docs/screenshots/02-cockpit-payments.webp)

## Cards

Card activity, freezes and events.

![Cards](docs/screenshots/03-cockpit-cards.webp)

## Card actions

Freezing a card from Customer 360: the reason is asked first, then a workflow calls the core-banking service.

![Card actions](docs/screenshots/06-card-actions.webp)

## Standing orders

Upcoming execution batches on a timeline, runs by day and the standing order register.

![Standing orders](docs/screenshots/10-standing-orders.webp)
