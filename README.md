# Theatre Radar

[![Stage](https://img.shields.io/badge/stage-research-orange)](ROADMAP.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Runtime](https://img.shields.io/badge/runtime-zero%20LLM-blue)](docs/architecture.md)

A resource-efficient theatre ticket monitoring and repertoire discovery project.

The goal is to replace repeated manual searches with subscriptions to productions, theatres and directors, and to notify users when matching tickets become available.

It is also an engineering exploration of one question: **how can an unreliable external data source be turned into trustworthy, timely notifications without an LLM or expensive infrastructure?**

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

Details: [Architecture](docs/architecture.md) · [Roadmap](ROADMAP.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Engineering guidelines](AGENTS.md) · [Changelog](CHANGELOG.md)

## Initial scope

Lenkom, Maly Theatre, Vakhtangov Theatre and Bolshoi Theatre are research targets, not verified integrations. The catalog is designed to support additional venues, works, productions and credited people.

## Resource targets

For an initial HTTP-only deployment: below 50 millicores average CPU, up to 256 MiB RAM and 1 GiB disk. These are engineering budgets, not measured production results. No paid model API is required.

## Testing and verification

The repository is being initialized. Earlier local research prototypes have not yet been imported; CI and reproducible test results are pending. Production readiness requires verified live inventory, permitted access, target-host resource measurements and recovery tests.

## License

[MIT](LICENSE). Third-party services and their data remain subject to their own terms.

Independent research project; not affiliated with theatres or ticket providers.
