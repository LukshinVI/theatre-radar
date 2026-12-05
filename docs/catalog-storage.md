# Durable catalog metadata (offline)

Issue #4, partial implementation. SQLite schema v3 adds an atomically replaced catalog snapshot per source and production and a persistent event-ownership index. A trusted importer must explicitly provide a complete, nonempty scope with verified event IDs, venue, city and timezone-aware local date/time. The repository does not yet implement that live importer. Catalog data is not inventory and does not trigger seat notifications.

The importer must record an explicit failed observation when a read or validation fails. Failures retain the last good metadata but make it unavailable through the current-data accessor. Out-of-order and expired observations cannot overwrite newer evidence. Historical IDs remain bound to their original source/production even when a newer catalog no longer lists them; reuse requires an explicit future correction workflow. Removed or missing dates do not mean sold out. Empty and partial inputs are rejected until source semantics are verified.

Purchase URLs are optional and never generated automatically. The only supported non-null URL shape is the previously observed official Maly purchase route with the matching numeric event ID. This is a structural check, not proof of a link's existence. Source labels and venue timezones must come from verified input, not a guessed mapping.

## Remaining work

The current public Maly date-selection page for a known production shows venue, city and date/time but repeats desktop and mobile listings. The web reader resolves purchase links to a generic shell and does not expose their event fragments. Consequently, the six previously observed event IDs must not be joined to the six displayed dates by position. No real catalog rows are published or treated as complete. See [access decision](ubs-access-decision.md) for the automated-collection NO-GO.

Integrate an authorized metadata feed and normalize verified records into the shared catalog/monitoring planner. Invalidate outdated catalog metadata in the event/outbox path before any live sender can run. The provisional current-catalog window is 24 hours; it is not a provider SLA. Historical ownership retention, source-specific caps and migration/backup recovery need operational evaluation. No external traffic or deployment is enabled.
