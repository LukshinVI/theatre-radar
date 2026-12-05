# Theatre Radar

[![CI](https://github.com/LukshinVI/theatre-radar/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/LukshinVI/theatre-radar/actions/workflows/ci.yml)
[![Stage](https://img.shields.io/badge/stage-research-orange)](ROADMAP.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A resource-efficient theatre ticket monitoring and repertoire discovery project.

The goal is to replace repeated manual searches with subscriptions to productions, theatres and directors, and to notify users when matching tickets become available.

The design prioritizes reliable inventory detection, conservative interpretation of source failures, and low operational overhead.

> Research stage. Live ticket inventory has not yet been verified. No production service is deployed.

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

The diagram represents the target architecture, not deployed components. Python, SQLite and HTTP-first collection are the proposed baseline. Browser automation is optional and subject to provider rules.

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

The offline suite covers inventory validation, in-memory state, conservative seat adjacency and one-shot connectivity diagnostics. The prototype now also contains normalized catalog matching, an in-process synthetic provider and subscription ticket filters ([details](docs/catalog-and-subscriptions.md)). The preceding geometry suite passed 29 test methods locally, including parameterized subtests. The expanded suite passed all 85 tests on Python 3.10 and 3.12, plus static checks and 97% combined statement/branch coverage ([run 18](https://github.com/LukshinVI/theatre-radar/actions/runs/47505389624)). See the [prototype audit](docs/audit/2026-12-05.md) for fixes, evidence and unresolved risks. Loopback HTTP integration and five synthetic capacity profiles also passed ([capacity run 2](https://github.com/LukshinVI/theatre-radar/actions/runs/47500713556)); see [capacity results](benchmarks/capacity-results.md). The initial remote CI run succeeded ([run 1](../../actions/runs/47499394941)); the expanded suite also passed ([run 2](../../actions/runs/47499789790)). See [inventory contract](docs/inventory-contract.md), [seat adjacency](docs/seat-adjacency.md), [connectivity diagnostics](docs/connectivity.md) and [synthetic benchmark](benchmarks/README.md). The offline [polling admission policy](docs/polling-policy.md) models source-wide cooldown, concurrency limits and failure isolation without starting network requests or background tasks. [Heterogeneous and accelerated endurance results](benchmarks/endurance-results.md) are available; sustained integrated operation remains unverified. Public source feasibility findings and unresolved access gates are recorded in [source research](docs/source-research.md) and the [updated access review](docs/source-access-review.md). A read-only [target preflight](docs/target-preflight.md) is available. Live provider adapters, persistent state and notifications are not yet implemented. Production readiness requires verified live inventory, permitted access, target-host resource measurements and recovery tests.

## License

[MIT](LICENSE). Third-party services and their data remain subject to their own terms.

Independent research project; not affiliated with theatres or ticket providers.
