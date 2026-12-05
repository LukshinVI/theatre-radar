# Integrated private demo acceptance

Issue #36. Run the disk-backed, accelerated offline profile on Linux:

    python -m benchmarks.demo_acceptance --cycles 1000

The stateful in-process Telegram emulator models update acknowledgement by
offset, callback acknowledgement and explicit rate limiting. The real button
handler, persistent runner and protocol adapter are used without a token,
HTTP or a ticket provider. The scenario creates a subscription via buttons,
restarts mid-session, creates a manual calendar entry, enables reminders,
simulates a 429, verifies persisted cooldown and both reminder windows,
rejects another sender and requests the fictional ticket demonstration.
It checks that no synthetic inventory reaches persistent event/outbox state.
Repeated menu/status/demo interactions and periodic reopen exercise disk
persistence and the exact update ledger. SQLite integrity and foreign keys
are checked at the end.

The existing capacity workflow runs the 1,000-cycle profile. Its
DEMO_ACCEPTANCE JSON records elapsed wall and process CPU time, Linux process
RSS high-water, submitted updates, ledger rows, accepted messages/reminders,
transport calls, restart count, initial/closed state size and sampled peak
database+WAL+SHM footprint. State sizes are sampled rather than continuously
observed. The unit test runs a smaller deterministic profile.

This is an accelerated synthetic workload with no HTTPS worker overhead,
network delay, real-time pacing or systemd limits. It does not certify target
host CPU/RAM, disk quota, sustained real-time operation or actual Telegram
delivery. Production provider integration and operational gates under #8
and #9 remain separate. Automatic backup infrastructure is deferred only
for the private demo. No live network calls or deployment are made.
