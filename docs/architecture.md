# Architecture (proposed)

Discovery collects repertoire metadata; subscription matching selects unique performances; inventory adapters normalize observations; validated snapshots feed change detection and a transactional outbox. SQLite persistence and reconciliation are implemented offline; systemd is proposed for deployment. No LLM runtime.

Source identity, performance identity, freshness, completeness and lock semantics must be checked before interpreting inventory. A failed observation cannot erase last known good inventory. Distinguish confirmed adjacency from inferred adjacency; missing full geometry means adjacency unknown.

Initial scope: Lenkom, Maly, Vakhtangov, Bolshoi. Subscriptions may target productions, works, theatres, directors and actors, with per-subscription filters. Catalog aliases must not merge ambiguous identities automatically.

The [offline UBS evidence path](ubs-scheme.md) is deliberately separate from validated production-neutral inventory. [SQLite event state](event-state.md) implements atomic subscription edits, observation updates and notification intents, but no external sender.

## Resource budget
20 performances at 5-minute intervals = 5760 checks/day. At 100 ms CPU/check this is 6.67 millicores for collection alone. Initial HTTP-only target: <50m average CPU, <=256 MiB RAM, <=1 GiB disk. Estimates, not measurements.

## Gates
Real inventory, source terms, target connectivity, accuracy, resource measurements, isolation and recovery must be verified before deployment.
