# Explicit private Telegram demo launcher

Issue #24. Linux/POSIX only. The launcher composes the existing Telegram-only
HTTPS transport and persistent UI runner. It does not import provider
transports or dispatch ticket notifications. The source hold remains in force.

A dedicated non-root service account must own an existing mode-0700 state
directory and mode-0600 configuration file, both outside the repository.
The state directory must have trusted parent directories. The local
configuration format is JSON with exactly the keys owner (positive numeric
Telegram user ID), token (dedicated bot token), and targets (one to 100 curated
target objects). Each target has id, label, field, value and optional role.
Example target object, using fictional data:

    {"id":"demo","label":"Demo performance","field":"production_id","value":"mock-demo"}

Use a dedicated bot not used by any other process or webhook. The numeric
bot identity is derived from its configured token. Never publish a real
configuration, token, recipient ID, database or update log.

Offline check (opens/migrates local state but makes no network request):

    python -m theatre_radar.demo_service --config /private/demo-config.json --state-dir /private/state --check

Explicit Telegram-only run, for use only after deployment approval:

    python -m theatre_radar.demo_service --config /private/demo-config.json --state-dir /private/state --run-telegram-demo

The launcher refuses root, validates private file ownership/modes and rejects
symlink state files. A persistent advisory flock prevents concurrent launchers
sharing the same state directory. It cannot stop a separate process using
the same bot token or a different directory; dedicate the bot and directory.
The process uses a restrictive umask, interruptible one-second minimum pacing,
and SIGINT/SIGTERM handling. Shutdown waits for the bounded current batch;
a forced interruption may leave an in-flight hold. No automatic replay of
uncertain UI sends. A held runtime exits with code 2; configure future service
supervision not to loop on that exit. Cooldowns persist across restarts.

Do not clear a hold until an operator has verified the previous process is
stopped, reconciled any ambiguous action, checked Telegram access and any
rate-limit deadline, and backed up state. Administrative recovery tooling is
still outstanding; no reset command is supplied.

Unit tests exercise configuration and state validation, lock contention,
signal handling and synthetic loop behavior. No real Telegram or ticket API
call, live token, deployment, systemd change or host resource measurement
was performed. Calendar content, additional filters, backup/restore and
integrated demo acceptance remain separate work.

See [manual calendar](manual-calendar.md) for the later owner-maintained calendar UI. Automatic reminders remain separate.

The [synthetic ticket demonstration](ticket-demo.md) is available on request from the menu and uses only an isolated in-memory database.

See [private demo readiness](demo-readiness.md) for the later one-update service limit, conditional deployment gates, deferred automatic backups and uninstalled systemd template.
