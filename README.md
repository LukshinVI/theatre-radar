# Theatre Radar

[![CI](https://github.com/LukshinVI/theatre-radar/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/LukshinVI/theatre-radar/actions/workflows/ci.yml)
[![Stage](https://img.shields.io/badge/stage-research-orange)](ROADMAP.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A resource-efficient theatre ticket monitoring and repertoire discovery project.

The goal is to replace repeated manual searches with subscriptions to productions, theatres and directors, and to notify users when matching tickets become available.

The design prioritizes reliable inventory detection, conservative interpretation of source failures, and low operational overhead.

> Research and offline prototype. Real UBS aggregate and flat seat-scheme responses have been inspected; production source validation and permission remain open. No production service is deployed.

## What is interesting here

| Problem | Proposed solution |
|---|---|
| A failed request looks like an empty inventory | Explicit source contracts and separate inventory and source-health states. Unknown never means sold out. |
| A ticket appears after a temporary outage | Compare validated snapshots without discarding the last known good state. |
| Consecutive seat numbers do not guarantee adjacency | Use validated layout topology; distinguish confirmed, inferred and unknown adjacency. |
| Many subscribers want the same performance | Collect inventory once per unique provider and performance. |
| External contracts change | Fail closed, detect contract drift and report degraded source health. |
| Notifications must survive restarts | Transactional state and outbox, with explicit handling of ambiguous delivery. |

## Architecture

```mermaid
flowchart TD
    A[Ticket providers] --> B[Source adapters]
    B --> C[Catalog and validation]
    C --> D[Subscription matching]
    D --> E[Inventory monitoring]
    E --> F[Change detection]
    F --> G[Notification outbox]
    G --> H[Telegram]
    C --> I[(SQLite)]
    E --> I
    F --> I
```

The diagram represents the target architecture, not deployed components. Python and SQLite are implemented offline; HTTP-first collection is the proposed live baseline. Browser automation is optional and subject to provider rules.

Details: [Architecture](docs/architecture.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Changelog](CHANGELOG.md)

## Initial scope

Lenkom, Maly Theatre, Vakhtangov Theatre and Bolshoi Theatre are research targets, not verified integrations. The catalog is designed to support additional venues, works, productions and credited people.

## Resource targets

For an initial HTTP-only deployment: below 50 millicores average CPU, up to 256 MiB RAM and 1 GiB disk. These are engineering budgets, not measured production results. No paid model API is required.

## Testing and verification

The consolidated inventory contract and in-memory state machine are implemented in [`theatre_radar/inventory.py`](theatre_radar/inventory.py). Run the offline suite with Python 3.10 or later:

```bash
python -m unittest discover -v
```

The offline suite is verified by GitHub CI on Python 3.10, 3.12 and 3.14 with static checks and a 90% combined coverage gate. Synthetic capacity checks are separate. These are development results, not production measurements.

Implemented offline components: [inventory contract](docs/inventory-contract.md), [catalog and subscription matching](docs/catalog-and-subscriptions.md), [seat adjacency](docs/seat-adjacency.md), [UBS aggregate research](docs/ubs-summary.md), [UBS seat-scheme research and replay](docs/ubs-scheme.md), [polling admission](docs/polling-policy.md), [SQLite subscriptions](docs/storage.md), [durable catalog metadata](docs/catalog-storage.md) and [transactional event state and notification intents](docs/event-state.md), [MVP request planning and command interface](docs/mvp-interface.md).

See the [prototype audit](docs/audit/2026-12-05.md), [capacity results](benchmarks/capacity-results.md), [endurance results](benchmarks/endurance-results.md), [source research](docs/source-research.md), [access review](docs/source-access-review.md) and [target preflight](docs/target-preflight.md). Authorized source collection and catalog discovery, authenticated Telegram transport, live delivery integration, full recovery, retention and production resource verification remain open. No raw captured provider responses are published.

## License

[MIT](LICENSE). Third-party services and their data remain subject to their own terms.

Independent research project; not affiliated with theatres or ticket providers.

Offline product components include [button interface](docs/button-interface.md), [delivery lifecycle](docs/delivery.md), [source hold](docs/source-access-gate.md) and [Telegram protocol adapter](docs/telegram-protocol.md).

The private Telegram-only demonstration supports manual sale openings, opt-in reminders, subscription management and a fictional ticket-return scenario. See [demo readiness](docs/demo-readiness.md). No ticket provider access or host deployment is authorized.
