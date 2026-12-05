# Offline button interface

Issue #6 (partial). A single configured positive numeric owner is the only
accepted private-chat identity. The offline Update projection requires a
future authenticated Telegram transport. No bot token, Bot API call or
real notification is included.

The button workflow covers a curated target catalog, pagination, quantity,
custom whole-ruble per-ticket budget, pair adjacency, confirmation, list,
filter edit, pause/resume and confirmed deletion. Status reports access holds;
the ticket panel explicitly says real monitoring is off. Dates, city and
sector controls, settings, actual Telegram update parsing and delivery remain
open. Existing selector restrictions and sectors are preserved during edits.

Schema v4 persists a single screen and opaque random callback tokens per owner
for 30 minutes. Rendering a new screen invalidates previous tokens. A durable
exact update-ID ledger rejects replay after reopen; a bounded ledger fails
closed at 100,000 entries instead of silently forgetting old updates. Retention
and Telegram update acknowledgement/response delivery need separate design.
A committed mutation followed by a lost UI response is not exactly-once UI
delivery. User can reopen the list to inspect committed state.

The update marker, mutation, and screen replacement are atomic using SQLite
transactions and nested savepoints. Optimistic subscription revisions reject
stale actions even if an old screen is still valid. No external traffic,
automatic booking or deployment.

See [optional subscription filters](subscription-filters.md) for the later date, weekday, city and sector controls. Actual provider identity mappings and live acceptance remain open.
