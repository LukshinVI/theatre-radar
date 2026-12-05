# Inventory contract

The normalized snapshot is an internal typed boundary, not a provider response schema. An adapter must verify identity, freshness, completeness, seat lock coverage and the meaning of an empty available inventory. Until these semantics are verified for a real provider, its output must not claim availability or sold-out status.

The state machine is scoped to one source and performance. It preserves the last good inventory across failures, ignores out-of-order observations (including those older than the latest failure), and emits newly free seat IDs. First valid discovery emits all free IDs; subsequent valid snapshots emit set differences. Old inventory is historical, not proof of current availability. Use State.current(now) to obtain the freshness- and health-gated view; last_good and health alone are not a current inventory. Ordering and age use UTC instants (including repeated local times at DST transitions).

The current state is in memory only. Persistence, price-change events, scheduling, external delivery and provider adapters are not implemented. Raw payload validation belongs at the adapter boundary. The five-minute freshness default is a provisional internal policy, not a verified provider caching interval.

## Verification

Run `python -m unittest discover -v` from the repository root with Python 3.10 or later. The initial consolidated suite passed 12 test methods locally, including parameterized subtests. No external traffic or real inventory was involved.
