# Offline SQLite state

The first persistent component stores independent, owner-scoped subscriptions and their typed catalog/ticket filters. The local database uses WAL, schema version 7 (with explicit v1-v6 migrations) and short immediate transactions. Create, edit (including pause/resume) and delete use parameterized SQL; edits and deletions require the expected revision. Tombstones prevent stale action replay via ID reuse; deletion erases the stored filter configuration but is not a forensic secure erase of database pages or backups.

The application must derive owner identity from an authenticated transport, never an arbitrary callback field. No Telegram transport, network polling, or notification delivery is enabled. The provisional limits are 100 active subscriptions per owner, 100 tickets and 100 sector labels per filter, 128 printable characters for identifiers, and bounded price values. These are engineering limits, not provider policy. Tombstone retention, backup/recovery, directory permissions, storage quotas, migration recovery and outbox delivery lifecycle require further work before deployment.

Tests cover round-trip persistence, reopen, independent subscriptions, cross-owner access, stale revisions, pause/resume, tombstones, input validation, transaction rollback and unsupported schema version.

See [transactional event state](event-state.md) for the normalized event and outbox prototype.

See [durable catalog metadata](catalog-storage.md) for the v3 schema; it is not yet a live importer.

See [offline button interface](button-interface.md) for v4 sessions, update replay ledger and nested transaction boundaries.

See [durable offline delivery lifecycle](delivery.md) for v5 claims, cooldowns and uncertain outcomes.

See [demo runner](demo-runner.md) for v6 durable transport state.

See [manual calendar](manual-calendar.md) for v7 independently maintained sale-opening records.
