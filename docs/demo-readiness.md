# Private demo readiness review

Issue #34. Scope: one dedicated bot and one authorized owner, manually entered
sale-opening calendar and opt-in reminders, fictional ticket-return scenario.
This is a repository self-review, not an external penetration test, measured
target-host audit or deployment authorization.

## Controls and disposition

- All built-in provider collection stays denied by the source-access gate;
  the demo launcher uses only the fixed Telegram HTTPS transport. The
  demonstration's in-memory inventory cannot populate the user's outbox.
- Explicit non-root launcher, private owned config/state, advisory state lock,
  private owner checks, bounded parsing, validated TLS, no redirect, sanitized
  errors, and persisted checkpoints/cooldowns already exist. These controls
  assume trusted code, OS, local configuration and parent directories.
- For the service launcher, limit each poll to one update. One iteration
  performs at most four HTTP calls (poll, callback acknowledgement, panel
  response, one due manual reminder), each with a 20-second subprocess
  deadline. The 100-second systemd stop timeout is a provisional operational
  allowance, not a hard end-to-end guarantee: process creation, SQLite locks
  and OS scheduling can add latency. Forced termination can leave a hold.
- Preserve explicit denial/rate-limit status even when a response body is
  invalid. A malformed response must not be interpreted as permission to
  immediately continue. If the connection fails before the response is
  received, the result remains uncertain; no exactly-once claim.
- The example unit uses a dedicated account, read-only system/application
  tree, dedicated writable state directory, no capabilities, no core dumps,
  50% CPU quota (500 millicores), 256 MiB memory maximum and 16-task limit.
  This is application-level fixed-origin egress, not an OS network allowlist.
  The unit is a template, not installed or verified on the target.
- Automatic backups and remote backup infrastructure are deferred for the
  private demonstration. Before updates or migrations, stop the demo and
  make a private SQLite-consistent local copy with SQLite backup API or
  sqlite3 .backup; never copy only the main file of an active WAL database.
  Check integrity and retain the prior application revision. Production
  backup and recovery acceptance remain open under #8 and #9.
- A 100,000-update ledger and 200 manual calendar entries per owner are
  bounded but not a retention policy. Monitor state/WAL and journal growth.
  1 GiB storage is a budget, not enforced by this unit. No real usage
  measurement has been made. No unattended restart: investigate held/failed
  state before explicit restart; do not clear a persisted hold blindly.

## Required target-host checks before enabling

1. Confirm explicit authorization for the **Telegram-only demo**, a dedicated
   bot token and known owner ID stored locally (never in Git or chat), and
   no other process/webhook using that token.
2. Review a dedicated non-root account, root-owned read-only application
   checkout, private owned config outside Git, dedicated state directory
   with trusted parents and actual effective cgroup/ancestor limits.
   Verify the example unit with systemd-analyze verify and inspect effective
   properties on the actual host. Do not alter co-hosted services or routes.
3. Record current CPU, RAM, disk and existing-service health. Verify a
   256 MiB memory ceiling, 500 millicore CPU ceiling, 16-task ceiling,
   and sufficient free disk for the 1 GiB budget. Measure actual overhead
   and check that other services remain healthy. Abort if limits or
   isolation cannot be guaranteed.
4. Run the offline --check as the service account, then only after approval
   run a bounded real Telegram smoke: /start, owner-only access, subscription
   edit, manual reminder and fictional demonstration. Verify restart,
   stop time, logs, persisted state and absence of provider traffic.
5. Rollback: stop/disable only this unit, preserve private state and inspect
   the reason. Restore the prior reviewed code revision; if schema is not
   compatible, restore the consistent pre-update database copy offline.
   Do not restart a second consumer with the same token.

**Decision:** GO for offline demo development and target-host planning.
Conditional GO for explicitly authorized isolated Telegram-only smoke after
the above gates. NO-GO for ticket provider polling, real inventory alerts,
unattended production deployment or claims of production readiness.
Full sustained integrated resource measurements, actual Telegram acceptance
and administrative recovery are separate outstanding checks.

See [integrated private demo acceptance](demo-acceptance.md) for the accelerated disk-backed synthetic profile. Actual host and live Telegram checks remain open.
