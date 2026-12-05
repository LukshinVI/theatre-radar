# Catalog and subscription matching

The offline prototype separates works, productions, theatres, credited people and performances through explicit catalog identities. Person aliases use Unicode normalization, case folding, whitespace and common quotation mark normalization. Aliases must be curated; ambiguous matches remain unresolved. No automatic transliteration, fuzzy matching or cross-provider identity merging is performed.

Catalog selectors combine with AND semantics within one subscription. Matching subscriptions combine with OR semantics for scheduling. A monitoring plan is keyed by provider and performance, so a shared interest triggers one collection operation. Different providers retain independent inventories and may hold different quotas. The initial prototype uses an in-memory catalog; live discovery and durable catalog storage are not implemented. Weekday filters use the performance timestamp's local offset; date bounds are timezone-aware and half-open. Unknown productions and past performances are excluded.

The ticket filter supports quantity, an inclusive per-ticket price cap and optional sectors. A price cap excludes unknown prices. The synthetic wire price is a fixture-defined total in kopecks, not evidence that real provider prices include fees. Sector filtering requires a matching layout revision and the sector mapping derived from the same verified graph. Adjacency is limited to pairs; inferred adjacency is opt-in. The result preserves each pair's confidence; callers must retain it in user-facing messages. All observed seat IDs, not just free seats, must belong to the bound graph. Non-adjacent requests for multiple seats return one deterministic lowest-known-price group, not every combination. An available performance with no matching options remains AVAILABLE.

## Emulator

The in-process emulator replays synthetic HTTP-like status and JSON body responses. Its decoder rejects malformed JSON, unknown fields, wrong identities, oversized bodies and invalid types. It is not a real provider API and does not open a socket. The end-to-end offline test covers catalog selection, one shared fetch, inventory validation, layout revision matching, price filtering and source failure recovery. Notification delivery, persistence, actual HTTP adapter parsing and provider terms verification remain open.

Run all tests with `python -m unittest discover -v`. The prototype has no external runtime dependencies.
